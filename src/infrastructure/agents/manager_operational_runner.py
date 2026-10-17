"""Bounded native graph pieces; accepted/source operations have no human message producer."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from time import monotonic
from typing import Any

from langchain_core.messages import AIMessage, SystemMessage, ToolMessage

from src.domain.entities.manager_agent_followup import ManagerAgentCaseToolReceipt
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    ManagerAgentCaseToolsPort,
    ManagerAgentOperationalOutputPort,
    ManagerAgentOperationalSourcesPort,
    RunContext,
)
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.services.checkpoint_safety import checkpoint_thread_id, mask_identity_in_model_text
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.agents.manager_agent import manager_agent_initial_input
from src.infrastructure.agents.manager_runner import (
    ManagerRequestWindowReached,
    _final_answer,
    _request_wait,
)
from src.infrastructure.agents.tick_driver import (
    PIECE_LIMIT_EVENT,
    AgentGraphDriver,
    piece_recursion_limit,
)
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.runtime.tick import DriveOutcome


@dataclass(frozen=True)
class ManagerAgentOperationalGraphRunner:
    graph_factory: Callable[
        [RunContext, Callable[[], None], Callable[[], ManagerAgentCaseToolReceipt | None]], Any
    ]
    resolve_context: Callable[[ClaimedRun, Any], RunContext]
    runtime_context_for: Callable[[RunContext], Any]
    operational_sources: ManagerAgentOperationalSourcesPort
    followups: ManagerAgentCaseToolsPort
    output: ManagerAgentOperationalOutputPort
    assert_run_lease: Callable[[RunContext], None]
    deadline_monotonic: Callable[[], float]
    now_monotonic: Callable[[], float] = monotonic
    safety_margin_seconds: float = 30.0
    minimum_call_window_seconds: float = 0.0
    terminal_graph_factory: (
        Callable[
            [RunContext, Callable[[], None], Callable[[], ManagerAgentCaseToolReceipt | None]], Any
        ]
        | None
    ) = None

    def __post_init__(self) -> None:
        for value in (self.safety_margin_seconds, self.minimum_call_window_seconds):
            if not math.isfinite(value) or value < 0:
                raise InvalidValue("operational request windows must be finite nonnegative seconds")

    def _window_available(self, *, reserve: float) -> bool:
        now, deadline = self.now_monotonic(), self.deadline_monotonic()
        if not math.isfinite(now) or not math.isfinite(deadline):
            raise InvalidValue("operational request requires a finite monotonic deadline")
        return now + reserve + self.safety_margin_seconds < deadline

    def __call__(self, claimed: ClaimedRun, scope: Any) -> DriveOutcome:
        def claimed_context() -> RunContext:
            context = self.resolve_context(claimed, scope)
            if context.identity.run_id != claimed.run_id or context.identity.tenant_id != getattr(
                scope, "tenant_id", None
            ):
                raise InvalidValue("operational context differs from its claimed tenant run")
            if context.run_version != claimed.run_version or context.lease_owner != (
                claimed.lease_owner or None
            ):
                raise VersionUnavailable("operational context differs from its exact graph claim")
            return context

        def current() -> RunContext:
            context = claimed_context()
            self.assert_run_lease(context)
            self.operational_sources.assert_current(context)
            return context

        entry = claimed_context()
        recovered = self.followups.recover_terminal_receipt(entry)
        if recovered is not None:
            return self._finish_recovered(claimed, scope, entry, recovered)

        # This producer context is immutable and was executable at entry. Only
        # the terminal receipt reader may keep it after its own handover stops
        # the live graph (+1). A later stopped request uses outer cancellation.
        producer = entry
        self.assert_run_lease(producer)
        self.operational_sources.assert_current(producer)

        def terminal_receipt() -> ManagerAgentCaseToolReceipt | None:
            receipt = self.followups.terminal_receipt(producer)
            if receipt is not None and (
                not receipt.terminal
                or receipt.run_id != claimed.run_id
                or receipt.case_id != producer.identity.authority_context.get("manager_case_id")
                or receipt.producer_run_version != claimed.run_version
                or receipt.producer_lease_owner != claimed.lease_owner
                or receipt.action not in {"complete_case", "ask_owner", "handover"}
            ):
                raise PermissionDenied(
                    "terminal receipt differs from this exact operational producer"
                )
            return receipt

        def terminal_outcome(receipt: ManagerAgentCaseToolReceipt) -> DriveOutcome:
            return DriveOutcome(
                done=True,
                event_name="manager.operational_terminal",
                payload_ref=receipt.result_ref,
                termination_reason="cancelled" if receipt.own_run_stop else "completed",
            )

        if not self._window_available(reserve=self.minimum_call_window_seconds):
            return _request_wait()

        def assert_runnable() -> None:
            # A receipt is END evidence, never permission for another call.
            if terminal_receipt() is not None:
                raise PermissionDenied(
                    "terminal operational work cannot call another model or tool"
                )
            current()
            if not self._window_available(reserve=self.minimum_call_window_seconds):
                raise ManagerRequestWindowReached("operational request window reached")

        graph = self.graph_factory(producer, assert_runnable, terminal_receipt)
        driver = AgentGraphDriver(
            graph=graph,
            context_for=lambda _claimed, _scope: self.runtime_context_for(current()),
            initial_input=lambda _claimed, _scope: manager_agent_initial_input(
                {
                    "messages": [
                        SystemMessage(
                            content=mask_identity_in_model_text(
                                self.operational_sources.load_input(current())
                            )
                        )
                    ],
                }
            ),
            piece_limit=piece_recursion_limit(graph),
            verified_terminal_end=lambda: terminal_receipt() is not None,
        )

        def finish_terminal(receipt: ManagerAgentCaseToolReceipt) -> DriveOutcome:
            config = {
                "configurable": {
                    "thread_id": checkpoint_thread_id(producer.identity.tenant_id, claimed.run_id)
                }
            }
            snapshot = driver._checkpoint_state(config)
            if snapshot.next:
                if snapshot.next != ("OperationalTerminalMiddleware.before_model",):
                    raise InvalidValue("terminal graph still has pending non-END work")
                # Only the installed explicit END hook is pending. The original
                # producer is context for this checkpoint bookkeeping, not a new
                # executable grant. No model/tool node can follow its jump.
                end_driver = replace(
                    driver,
                    piece_limit=None,
                    context_for=lambda _claimed, _scope: self.runtime_context_for(producer),
                )
                end_driver(claimed, scope)
                snapshot = driver._checkpoint_state(config)
            if not snapshot.created_at or snapshot.next or getattr(snapshot, "tasks", ()):
                raise InvalidValue("terminal graph has no committed END checkpoint")
            if terminal_receipt() != receipt:
                raise PermissionDenied("terminal receipt changed during END bookkeeping")
            return terminal_outcome(receipt)

        while True:
            receipt = terminal_receipt()
            if receipt is not None:
                return finish_terminal(receipt)
            try:
                assert_runnable()
                outcome = driver(claimed, scope)
            except ManagerRequestWindowReached:
                return _request_wait()
            receipt = terminal_receipt()
            if receipt is not None:
                # The explicit before_model END hook ran before ordinary model
                # guards. Its committed receipt is authoritative for outer END;
                # no fresh executable context is resolved after own handover.
                return finish_terminal(receipt)
            if outcome.done:
                if outcome.termination_reason != "completed":
                    return outcome
                context = current()
                if not self._window_available(reserve=0):
                    return _request_wait()
                if self.output.prior_output(context) is None:
                    config = {
                        "configurable": {
                            "thread_id": checkpoint_thread_id(
                                context.identity.tenant_id, claimed.run_id
                            )
                        }
                    }
                    text = _final_answer(graph.get_state(config))
                    if text is None:
                        raise InvalidValue(
                            "completed operational graph has no durable final answer"
                        )
                    self.output.publish_final(context, text, "final-operational-answer")
                return outcome
            if outcome.event_name not in {PIECE_LIMIT_EVENT, "agent.pending"}:
                return outcome

    def _finish_recovered(
        self,
        claimed: ClaimedRun,
        scope: Any,
        context: RunContext,
        receipt: ManagerAgentCaseToolReceipt,
    ) -> DriveOutcome:
        """A new claim can reflect an existing mutation, never acquire execution rights."""
        if self.terminal_graph_factory is None:
            raise PermissionDenied("terminal recovery requires its separate non-executing graph")
        if (
            not receipt.terminal
            or receipt.own_run_stop
            or receipt.run_id != claimed.run_id
            or receipt.case_id != context.identity.authority_context.get("manager_case_id")
            or receipt.producer_run_version >= claimed.run_version
            or receipt.action not in {"complete_case", "ask_owner"}
        ):
            raise PermissionDenied("recovery receipt differs from this claimed operational run")

        def no_execution() -> None:
            raise PermissionDenied("terminal recovery cannot execute any model or tool")

        def probe() -> ManagerAgentCaseToolReceipt:
            current = self.followups.recover_terminal_receipt(context)
            if current != receipt:
                raise PermissionDenied("terminal recovery proof changed during bookkeeping")
            return current

        probe()
        graph = self.terminal_graph_factory(context, no_execution, probe)
        driver = AgentGraphDriver(
            graph=graph,
            context_for=lambda _claimed, _scope: self.runtime_context_for(context),
            initial_input=lambda _claimed, _scope: _no_recovery_seed(),
        )
        config = {
            "configurable": {
                "thread_id": checkpoint_thread_id(context.identity.tenant_id, claimed.run_id),
            }
        }
        snapshot = driver._checkpoint_state(config)
        if not snapshot.created_at:
            raise PermissionDenied("terminal recovery requires an existing durable checkpoint")
        if snapshot.next == ("tools",):
            result = _committed_tool_result(snapshot, receipt)
            probe()
            # update_state executes the installed tools node's writers/reducers,
            # not its handler. The next actual node must be the explicit END hook.
            graph.update_state(config, {"messages": [result]}, as_node="tools")
            snapshot = driver._checkpoint_state(config)
        if snapshot.next:
            if snapshot.next != ("OperationalTerminalMiddleware.before_model",):
                raise PermissionDenied("terminal recovery still has pending executable work")
            probe()
            driver(claimed, scope)
            snapshot = driver._checkpoint_state(config)
        if not snapshot.created_at or snapshot.next or getattr(snapshot, "tasks", ()):
            raise PermissionDenied("terminal recovery has no committed END checkpoint")
        probe()
        return DriveOutcome(
            done=True,
            event_name="manager.operational_terminal",
            payload_ref=receipt.result_ref,
            termination_reason="completed",
        )


def _no_recovery_seed() -> dict[str, Any]:
    raise PermissionDenied("terminal recovery cannot seed a new graph")


def _committed_tool_result(snapshot: Any, receipt: ManagerAgentCaseToolReceipt) -> ToolMessage:
    """Verify the one pending call against the durable server receipt before reflection."""
    tasks: Sequence[Any] = getattr(snapshot, "tasks", ())
    if len(tasks) != 1 or tasks[0].name != "tools" or getattr(tasks[0], "interrupts", ()):
        raise PermissionDenied("terminal recovery cannot replace other pending tasks or approval")
    values = getattr(snapshot, "values", None)
    messages = values.get("messages") if isinstance(values, Mapping) else None
    if not isinstance(messages, (list, tuple)) or not messages:
        raise PermissionDenied("terminal recovery requires its saved tool call")
    ai_index = next(
        (
            index
            for index in range(len(messages) - 1, -1, -1)
            if isinstance(messages[index], AIMessage)
        ),
        None,
    )
    if ai_index is None:
        raise PermissionDenied("terminal recovery requires its saved model tool call")
    ai = messages[ai_index]
    if len(ai.tool_calls) != 1 or ai.invalid_tool_calls:
        raise PermissionDenied("terminal recovery requires exactly one saved valid tool call")
    call = ai.tool_calls[0]
    arguments = call.get("args")
    if (
        call.get("id") != receipt.tool_call_id
        or call.get("name") != receipt.action
        or not isinstance(arguments, dict)
    ):
        raise PermissionDenied("terminal recovery call differs from its committed receipt")
    if receipt.action == "complete_case" and not arguments:
        canonical = {}
    elif (
        receipt.action == "ask_owner"
        and set(arguments) <= {"question", "conflicting_instructions"}
        and isinstance(arguments.get("question"), str)
        and type(arguments.get("conflicting_instructions", False)) is bool
    ):
        canonical = {
            "question": arguments["question"],
            "conflicting_instructions": arguments.get("conflicting_instructions", False),
        }
    else:
        raise PermissionDenied("terminal recovery call arguments are not canonical")
    digest = hashlib.sha256(
        json.dumps(
            {"action": receipt.action, "case_id": receipt.case_id, "arguments": canonical},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode()
    ).hexdigest()
    expected_lifecycle = (
        CaseLifecycle.RESOLVED.value
        if receipt.action == "complete_case"
        else CaseLifecycle.NEEDS_TAKEOVER.value
    )
    if receipt.arguments_sha256 != digest or receipt.result_lifecycle != expected_lifecycle:
        raise PermissionDenied("terminal recovery lacks the exact committed arguments and result")
    content = json.dumps({"case_version": receipt.after_version, "lifecycle": expected_lifecycle})
    trailing = messages[ai_index + 1 :]
    if len(trailing) > 1 or any(not isinstance(message, ToolMessage) for message in trailing):
        raise PermissionDenied("terminal recovery contains other pending tool results")
    if trailing:
        existing = trailing[0]
        if (
            existing.tool_call_id != receipt.tool_call_id
            or existing.content != content
            or existing.status != "success"
        ):
            raise PermissionDenied("terminal recovery saved result differs from its receipt")
        return existing
    return ToolMessage(
        content=content,
        tool_call_id=receipt.tool_call_id,
        name=receipt.action,
        id=f"manager-terminal-recovery:{receipt.receipt_id}",
    )
