"""매니저 메시지의 모델·도구 출력과 실제 체크포인트 직렬화 경계를 보호합니다."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import fields, is_dataclass, replace
from typing import Any, cast

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ModelRequest, ModelResponse, ToolCallRequest
from langchain_core.messages import AnyMessage, BaseMessage, ToolMessage, convert_to_messages
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.serde.base import SerializerProtocol
from langgraph.types import Command

from src.domain.services.checkpoint_safety import mask_identity_in_model_text
from src.domain.services.observability import REDACTED_SPAN
from src.domain.services.safe_model_data import contains_sensitive_identity_data


def sanitize_manager_text_data(value: Any) -> Any:
    """문장과 구조화 도구 본문을 가립니다. 도메인 참조와 검토 hash는 그대로 둡니다."""
    if isinstance(value, str):
        return mask_identity_in_model_text(value)
    if isinstance(value, bytes):
        return mask_identity_in_model_text(value.decode("utf-8", errors="strict")).encode()
    if isinstance(value, Mapping):
        return {
            key: REDACTED_SPAN
            if not isinstance(item, (Mapping, list, tuple))
            and contains_sensitive_identity_data({key: item})
            else sanitize_manager_text_data(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [sanitize_manager_text_data(item) for item in value]
    if isinstance(value, tuple):
        return tuple(sanitize_manager_text_data(item) for item in value)
    return value


def _sanitize_message(message: BaseMessage) -> BaseMessage:
    updates = {
        key: sanitize_manager_text_data(getattr(message, key))
        for key in ("content", "additional_kwargs", "response_metadata", "artifact")
        if hasattr(message, key)
    }
    for key in ("tool_calls", "invalid_tool_calls"):
        if hasattr(message, key):
            updates[key] = [
                {**call, "args": sanitize_manager_text_data(call.get("args"))}
                for call in getattr(message, key)
            ]
    return message.model_copy(update=updates)


def sanitize_manager_messages(messages: Sequence[Any]) -> list[AnyMessage]:
    return [
        cast(AnyMessage, _sanitize_message(message)) for message in convert_to_messages(messages)
    ]


def _checkpoint_messages(value: Any) -> Any:
    """메시지 채널만 바꿉니다. checkpoint ID·버전·멱등키는 재작성하지 않습니다."""
    if isinstance(value, BaseMessage):
        return _sanitize_message(value)
    if isinstance(value, Mapping):
        return {
            key: sanitize_manager_messages(item)
            if key == "messages"
            and isinstance(item, (list, tuple))
            and all(
                isinstance(message, (BaseMessage, str, Mapping, list, tuple)) for message in item
            )
            else _checkpoint_messages(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_checkpoint_messages(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_checkpoint_messages(item) for item in value)
    if is_dataclass(value) and not isinstance(value, type):
        return replace(
            value,
            **{
                field.name: _checkpoint_messages(getattr(value, field.name))
                for field in fields(value)
            },
        )
    return value


class ManagerCheckpointSerializer(SerializerProtocol):
    """초기 __start__ 입력과 pending tool/model writes도 저장 전에 가립니다."""

    def __init__(self, inner: SerializerProtocol) -> None:
        self.inner = inner

    def dumps_typed(self, obj: Any) -> tuple[str, bytes]:
        return self.inner.dumps_typed(_checkpoint_messages(obj))

    def loads_typed(self, data: tuple[str, bytes]) -> Any:
        return self.inner.loads_typed(data)


def protect_manager_checkpointer(saver: BaseCheckpointSaver[Any]) -> BaseCheckpointSaver[Any]:
    if not isinstance(saver.serde, ManagerCheckpointSerializer):
        saver.serde = ManagerCheckpointSerializer(saver.serde)
    return saver


def _tool_result(result: ToolMessage | Command[Any]) -> ToolMessage | Command[Any]:
    if isinstance(result, ToolMessage):
        return _sanitize_message(result)  # type: ignore[return-value]
    return replace(result, update=_checkpoint_messages(result.update))


class ManagerPrivacyMiddleware(AgentMiddleware[Any, Any]):
    """메시지가 현재 그래프·모델 문맥에 들어갈 때도 가립니다."""

    def before_agent(self, state: Any, runtime: Any) -> dict[str, Any]:
        return {"messages": sanitize_manager_messages(state["messages"])}

    async def abefore_agent(self, state: Any, runtime: Any) -> dict[str, Any]:
        return self.before_agent(state, runtime)

    def wrap_model_call(
        self, request: ModelRequest[Any], handler: Callable[[ModelRequest[Any]], ModelResponse[Any]]
    ) -> ModelResponse[Any]:
        result = handler(request.override(messages=sanitize_manager_messages(request.messages)))
        return ModelResponse(
            result=[_sanitize_message(message) for message in result.result],
            structured_response=sanitize_manager_text_data(result.structured_response),
        )

    async def awrap_model_call(
        self,
        request: ModelRequest[Any],
        handler: Callable[[ModelRequest[Any]], Awaitable[ModelResponse[Any]]],
    ) -> ModelResponse[Any]:
        result = await handler(
            request.override(messages=sanitize_manager_messages(request.messages))
        )
        return ModelResponse(
            result=[_sanitize_message(message) for message in result.result],
            structured_response=sanitize_manager_text_data(result.structured_response),
        )

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        return _tool_result(handler(request))

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        return _tool_result(await handler(request))
