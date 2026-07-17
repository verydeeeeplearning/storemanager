"""Checkpoint-safe exception boundary shared by durable LangGraph runtimes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langgraph.errors import GraphBubbleUp

from src.domain.errors import RunStopRequested
from src.domain.services.async_handoff import VersionUnavailable

SAFE_VERSION_UNAVAILABLE_MESSAGE = "runtime artifact version unavailable"
GRAPH_TASK_FAILURE_REF = "error:graph-task-failed"
VERSION_UNAVAILABLE_FAILURE_REF = "error:runtime-version-unavailable"


class GraphNodeExecutionError(RuntimeError):
    """Safe checkpoint-facing error for a durable graph node."""


class GraphTransientNodeError(GraphNodeExecutionError):
    """Sanitized transient error eligible for an explicitly safe node retry."""


class GraphVersionUnavailable(VersionUnavailable):
    """Checkpoint-safe form that preserves version-unavailable semantics."""


class GraphRunStopped(GraphNodeExecutionError):
    """Checkpoint-safe stop signal emitted before another node starts."""


def safe_graph_node(name: str, node: Callable[[Any, Any], Any]) -> Any:
    """Normalize node failures before LangGraph serializes ``__error__`` writes."""

    def guarded(state: Any, runtime: Any) -> Any:
        failure: Exception | None = None
        try:
            return node(state, runtime)
        except GraphBubbleUp:
            raise
        except RunStopRequested:
            failure = GraphRunStopped("durable graph run stop requested")
        except VersionUnavailable:
            failure = GraphVersionUnavailable(SAFE_VERSION_UNAVAILABLE_MESSAGE)
        except (TimeoutError, ConnectionError):
            failure = GraphTransientNodeError(f"durable graph node {name} failed transiently")
        except Exception:
            failure = GraphNodeExecutionError(f"durable graph node {name} failed")

        # Raise outside the ``except`` block so Python does not retain the raw
        # provider/tool exception in ``__context__``.  ``raise ... from None``
        # only suppresses display; observability SDKs can still inspect that object.
        raise failure

    return guarded


def checkpoint_failure_reason(error: Any) -> str | None:
    """Classify only errors emitted by ``safe_graph_node``; never inspect raw text."""

    if isinstance(error, GraphVersionUnavailable) or str(error) == repr(
        GraphVersionUnavailable(SAFE_VERSION_UNAVAILABLE_MESSAGE)
    ):
        return "version_unavailable"
    if isinstance(error, GraphRunStopped) or (
        isinstance(error, str) and error.startswith("GraphRunStopped('")
    ):
        return "cancelled"
    if isinstance(error, GraphNodeExecutionError) or (
        isinstance(error, str)
        and error.startswith(("GraphNodeExecutionError('", "GraphTransientNodeError('"))
    ):
        return "failed"
    return None
