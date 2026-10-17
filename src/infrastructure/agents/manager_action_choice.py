"""Server-owned selection identity and authorized-choice callback contracts."""

from collections.abc import Callable, Mapping
from typing import Any

from langchain_core.messages import AIMessage

from src.domain.errors import InvalidValue

AuthorizedManagerChoice = Callable[[str, Mapping[str, Any], str, str], Mapping[str, Any] | None]


def manager_selection_id(
    state: Any,
    *,
    tool_name: str,
    tool_call_id: str,
    arguments: Mapping[str, Any] | None = None,
) -> str:
    """Use the saved model message that actually produced this runtime tool call."""
    messages = state.get("messages") if isinstance(state, Mapping) else None
    if not isinstance(messages, (list, tuple)):
        raise InvalidValue("manager selection requires its saved model message")
    current = next((item for item in reversed(messages) if isinstance(item, AIMessage)), None)
    if (
        current is None
        or not isinstance(current.id, str)
        or not current.id.strip()
        or len(current.id) > 200
        or current.invalid_tool_calls
    ):
        raise InvalidValue("manager selection has no valid saved model message identity")
    matched = [item for item in current.tool_calls if item.get("id") == tool_call_id]
    if len(matched) != 1 or matched[0].get("name") != tool_name:
        raise InvalidValue("manager selection differs from its actual runtime call")
    if arguments is not None and matched[0].get("args") != dict(arguments):
        # ToolNode overwrites its injected runtime argument. That preserves
        # server authority, but the invalid model argument is still no choice.
        raise InvalidValue("manager selection arguments differ from its saved model call")
    return current.id
